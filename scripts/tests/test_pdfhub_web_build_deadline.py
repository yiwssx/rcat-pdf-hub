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

    def test_exact_one_use_recovery(self):
        source, run, artifact, wrapper = guard.RECOVERY_PINS
        now = datetime(2026,12,20,4,tzinfo=timezone.utc)
        def window(**updates):
            q = dict(kind="rcat.pdfhub.web.private-build-window.v1", repository_id=1343419944,
                     source=source, run_id=run, artifact_id=artifact, wrapper_digest=wrapper,
                     standing_digest="sha256:"+"c"*64, tree=guard.RECOVERY_TREE,
                     issued_at="2026-12-20T03:30:00Z", expires_at="2026-12-20T05:30:00Z",
                     recovery=guard.RECOVERY)
            q.update(updates)
            return q
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp); output=home/"rcat-pdfhub-stage/output"
            output.mkdir(parents=True,mode=0o700)
            env=dict(HOME=tmp, PDFHUB_STAGE_OUTPUT_ROOT=str(output),
                     PDFHUB_STAGE_STANDING_DIGEST="sha256:"+"c"*64,
                     PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE=guard.RECOVERY_TREE,
                     PDFHUB_STAGE_PILOT_BRIDGE=guard.RECOVERY_BRIDGE,
                     PDFHUB_STAGE_PILOT_ISSUED_AT="2026-12-19T01:00:32Z",
                     PDFHUB_STAGE_PILOT_EXPIRES_AT="2027-01-18T01:00:32Z")
            pins=[guard.RECOVERY_BASELINE,source,str(run),str(artifact),wrapper]
            prefix="web-next-build-"+guard.RECOVERY_BASELINE
            origin=output/(prefix+".attempt.json")
            marker=output/(prefix+".recovery-attempt.json")
            raw_original=json.dumps(dict(kind="rcat.pdfhub.web.next-build.attempt.v1",
                                         baseline=guard.RECOVERY_BASELINE,bridge=guard.RECOVERY_BRIDGE,
                                         source=source,run_id=run,artifact_id=artifact,wrapper_digest=wrapper,
                                         deployment_authorized=False),sort_keys=True,separators=(",",":")).encode()
            self.assertEqual(hashlib.sha256(raw_original).hexdigest(),guard.RECOVERY["attempt_sha256"])
            origin.write_bytes(raw_original); origin.chmod(0o600)
            def call(action, args, q=None, t=now):
                raw=json.dumps(window() if q is None else q).encode()
                env["PDFHUB_BUILD_WINDOW_SEAL"]=hashlib.sha256(raw).hexdigest()
                return guard.recovery_action(action,raw,env,args,t)
            ordinary=window(); ordinary.pop("recovery")
            self.assertEqual(call("check",pins[:1],ordinary),"ORDINARY")
            self.assertFalse(marker.exists())
            for bad in (window(recovery=dict(guard.RECOVERY,kind="retry")),
                        window(recovery=dict(guard.RECOVERY,attempt_sha256="0"*64)),
                        window(recovery=dict(guard.RECOVERY,prior_window_sha256="0"*64)),
                        window(recovery=dict(guard.RECOVERY,prior_log_sha256="0"*64)),
                        window(source="e"*40), window(run_id=run+1), window(artifact_id=artifact+1),
                        window(issued_at="2026-12-20T02:59:41Z",expires_at="2026-12-20T04:59:41Z")):
                with self.assertRaises(ValueError):
                    call("check",pins[:1],bad)
            with self.assertRaises(ValueError):
                call("check",pins[:1],t=now+timedelta(hours=2))
            with self.assertRaises(ValueError):
                call("reserve",pins[:1]+["e"*40]+pins[2:])
            with patch.object(guard,"recovery_engine_clear",side_effect=ValueError), self.assertRaises(ValueError):
                call("reserve",pins)
            with patch.object(guard,"recovery_engine_clear"):
                origin.write_bytes(raw_original+b" ")
                with self.assertRaises(ValueError):
                    call("reserve",pins)
                origin.write_bytes(raw_original)
                candidate=output/("pdfhub-stage-web-"+source[:12]+"-AbCd12")
                candidate.mkdir()
                with self.assertRaises(ValueError):
                    call("reserve",pins)
                candidate.rmdir()
                self.assertEqual(call("check",pins[:1]),"RECOVERY")
                self.assertEqual(call("reserve",pins),"RECOVERY")
                self.assertEqual(origin.read_bytes(),raw_original)
                copy=marker.read_bytes()
                for action,args in (("check",pins[:1]),("reserve",pins),("verify",pins+[candidate.name])):
                    with self.assertRaises(ValueError):
                        call(action,args)
                candidate.mkdir()
                self.assertEqual(call("verify",pins+[candidate.name]),"RECOVERY")
                with self.assertRaises(ValueError):
                    call("verify",pins+[candidate.name],window(issued_at="2026-12-20T03:31:00Z"))
                self.assertEqual(marker.read_bytes(),copy)
                self.assertEqual(origin.read_bytes(),raw_original)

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

    def test_failed_original_routes_only_exact_recovery_to_fixed_predecessor(self):
        b=(ROOT/"scripts/pdfhub-stage-web-candidate.sh").read_text()
        begin=b.index('if [[ $# != 0 ]]; then'+"\n"+'    mode=update')
        end=b.index('        metadata="$(discover_next)"',begin)
        snippet=b[begin:end]+'        echo REACHED_DISCOVERY\n    fi\nfi\n'
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            output=base/"output"
            output.mkdir()
            (output/("web-next-build-"+guard.RECOVERY_BASELINE+".attempt.json")).write_text("{}")
            prelude=r'''
set -euo pipefail
die() { echo "$*" >&2; exit 1; }
python3() {
    case "$*" in
       *--recovery-check*) echo CHECK >> "$TRACE"
           [[ "$MODE" != REFUSED ]] || return 1
           printf '%s\n' "$MODE" ;;
       *web-published-tip*) echo STRICT_TIP >> "$TRACE"; return 1 ;;
       *web-published-predecessor*) echo "FIXED:${@: -1}" >> "$TRACE"; printf '%s\n' "${@: -1}" ;;
       *) return 1 ;;
    esac
}
standing=1
bridge="$FIXED_BRIDGE"
recovery_mode=ORDINARY
'''
            trace=base/"trace"
            env=dict(PATH="/usr/bin:/bin", TRACE=str(trace), FIXED_BRIDGE=guard.RECOVERY_BRIDGE,
                     PDFHUB_STAGE_NEXT_APPROVAL="APPROVED_NEXT_PRIVATE_STAGE_BUILD_ONLY",
                     PDFHUB_STAGE_OUTPUT_ROOT=str(output), PDFHUB_STAGE_VERIFY_KEY="fixture",
                     PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE=guard.RECOVERY_TREE)
            for mode,want,seen in (("REFUSED",1,["CHECK"]),("ORDINARY",1,["CHECK","STRICT_TIP"]),
                                  ("RECOVERY",0,["CHECK","FIXED:"+guard.RECOVERY_BASELINE])):
                trace.write_text("")
                p=subprocess.run(["bash","-c",prelude+snippet,"fixture","--discover-next-private-engine"],
                                 env=dict(env,MODE=mode),text=True,capture_output=True,timeout=4)
                self.assertEqual(p.returncode,want,p.stderr)
                self.assertEqual(trace.read_text().splitlines(),seen)
                self.assertEqual("REACHED_DISCOVERY" in p.stdout,want==0)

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
        self.assertIn('[[ "$recovery_mode" == ORDINARY ]]', b)
        self.assertIn('[[ ! -e "$existing_attempt" && ! -L "$existing_attempt" ]]', b)
        self.assertLess(b.index("--recovery-reserve"), b.index("    start_private_engine\n", b.index("--recovery-reserve")))
        self.assertLess(b.index("--recovery-verify"), b.index("<<\'ENROLLMENT_BINDING\'"))
        for token in ("--kill-after=10s", 'RuntimeMaxSec=${engine_seconds}s', "RuntimeMaxUSec", '12s systemd-run',
                      "TimeoutStopUSec", "stop_private_engine", "trap cleanup EXIT", "trap 'exit 143' TERM"):
            self.assertIn(token, b)
        self.assertIn("deadline_recheck\nopenssl dgst -sha256 -sign", b)
        self.assertIn("deadline_recheck\n    openssl dgst -sha256 -sign", b)
        self.assertIn("deadline_recheck\n    python3 -B - \"$candidate\" <<'PUBLISH_BINDING'", b)


    def test_private_buildkit_stops_before_daemon_and_fails_closed(self):
        # Exercise the launcher's real shell functions with fake Docker and
        # systemd APIs; the fixture substitutes the local socket predicate only.
        script=(ROOT/"scripts/pdfhub-stage-web-candidate.sh").read_text()
        code=script.split("stop_private_buildkit() {",1)[1].split("start_private_engine() {",1)[0]
        code=("stop_private_buildkit() {"+code).replace("/usr/bin/timeout","guard_timeout")
        code=code.replace("""[[ -S "$sock" && ! -L "$sock" && "$(stat -c '%u' "$sock")" == "$(id -u)" ]]""",
                          """[[ "$sock" == /exact.sock ]]""")
        code=code.replace("""[[ -S "$sock" || -L "$sock" ]]""","""[[ "$sock" == /exact.sock ]]""")
        code=code.replace("""[[ ! -S "$sock" && ! -L "$sock" && "$child_ok" == 1 ]]""","""[[ "$child_ok" == 1 ]]""")
        fixture=r'''set -eu
sock=/exact.sock engine_work=/private engine_unit=unit builder=pdfhub-stage-builder
guard_timeout() { shift 3; "$@"; }
docker() {
 [[ "$1 $2" == '-H unix:///exact.sock' ]] || return 2
 shift 2
 printf '%s\n' "$*" >&2
 case "$*" in
 'info --format {{.DockerRootDir}}') echo "${ROOT_DIR:-/private/data}" ;;
 'info --format {{json .SecurityOptions}}') echo '[name=rootless]' ;;
 'container ls '* ) printf '%064d\n' 1 ;;
 'container stop '* ) [[ "${FAIL_STOP:-0}" == 0 ]] ;;
 'container inspect '* ) echo "${STATE:-/buildx_buildkit_pdfhub-stage-builder0 false 0}" ;;
 *) return 2 ;;
 esac
}
systemctl() {
 printf '%s\n' "$*" >&2
 case "$*" in
 *'LoadState --value') echo loaded ;;
 *'ActiveState --value') echo inactive ;;
 *'MainPID --value') echo 0 ;;
 *stop*) : ;;
 *) return 2 ;;
 esac
}
'''
        for env, passed in (({}, True), ({"ROOT_DIR":"/foreign"},False),
                            ({"FAIL_STOP":"1"},False),
                            ({"STATE":"/buildx_buildkit_pdfhub-stage-builder0 true 5"},False)):
            with self.subTest(env=env):
                proc=subprocess.run(["bash","-s"],input=fixture+code+"\nstop_private_engine\n",
                                    env={"PATH":"/usr/bin:/bin",**env},capture_output=True,text=True,timeout=10)
                self.assertEqual(proc.returncode==0,passed,proc.stderr)
                self.assertEqual("PDFHUB_PRIVATE_ENGINE_STOP=PASS" in proc.stdout,passed)
                if passed:
                    self.assertLess(proc.stderr.index("container stop --time 5"),proc.stderr.index("--user stop unit.service"))
                if "ROOT_DIR" in env:
                    self.assertNotIn("container stop",proc.stderr)
