import hashlib
import io
import os
import tarfile
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class DrillCleanupTest(unittest.TestCase):
    def run_drill(self, **controls):
        """Run the public shell entrypoint with a disposable stub daemon."""
        with tempfile.TemporaryDirectory(prefix="pdfhub-dr-cleanup-test-") as tmp:
            root = Path(tmp)
            scripts = root / "scripts"
            scripts.mkdir()
            bin_dir = root / "bin"
            bin_dir.mkdir()
            backup = root / "backup"
            backup.mkdir()
            storage = controls.pop("STORAGE", "local")
            archive = "pdf-data.tar.gz" if storage == "local" else "s3-objects.tar.gz"
            missing_pin = controls.pop("MISSING_PIN", "")
            duplicate_pin = controls.pop("DUPLICATE_PIN", False)
            corrupt = controls.pop("CORRUPT", "")
            (backup / "manifest.env").write_text(f"PDFHUB_BACKUP_FORMAT=1\nPDFHUB_STORAGE_BACKEND={storage}\n")
            (backup / "postgres.dump").write_bytes(b"PGDMP" + b"synthetic")
            with tarfile.open(backup / archive, "w:gz") as output:
                info = tarfile.TarInfo("synthetic.txt")
                info.size = 1
                output.addfile(info, io.BytesIO(b"x"))
            checksums = [
                f"{hashlib.sha256((backup / name).read_bytes()).hexdigest()}  {name}\n"
                for name in ("manifest.env", "postgres.dump", archive)
                if name != missing_pin
            ]
            if duplicate_pin:
                checksums.append(checksums[0])
            (backup / "SHA256SUMS").write_text("".join(checksums))
            if corrupt:
                (backup / corrupt).write_bytes(b"corrupted")
            for name in ("dr-drill.sh", "verify-backup.sh"):
                shutil.copyfile(ROOT / "scripts" / name, scripts / name)
            (scripts / "restore.sh").write_text('exit "${RESTORE_EXIT:-0}"\n')
            (scripts / "select-drill-port.py").write_text("print(19876)\n")
            (scripts / "load-smoke.py").write_text("pass\n")
            (bin_dir / "curl").write_text("#!/bin/sh\nexit 0\n")
            (bin_dir / "rm").write_text(textwrap.dedent("""\
                #!/bin/sh
                case "$*" in
                  *pdfhub-drill-*-nas*) exit "${REMOVE_EXIT:-0}" ;;
                  *) exit 0 ;;
                esac
            """))
            (bin_dir / "docker").write_text(textwrap.dedent("""\
                #!/bin/sh
                if [ "$1" = compose ]; then
                  [ "$2" = -p ] || exit 91
                  case "$3" in pdfhub-drill-*) ;; *) exit 92 ;; esac
                  shift 3
                  if [ "$1" = --profile ]; then [ "$2" = s3 ] || exit 98; shift 2; fi
                  case "$1" in
                    config) printf '%s\\n' '{"services":{"api":{"environment":{"PDFHUB_CLAMAV_ENABLED":"false"}}}}' ;;
                    down) exit "${DOWN_EXIT:-0}" ;;
                    up|build|ps|logs) ;;
                    *) exit 93 ;;
                  esac
                elif [ "$2" = ls ]; then
                  kind="$1"
                  if [ "$kind" = container ]; then
                    [ "$3 $4 $5" = "-q --all --filter" ] || exit 94
                    label="$6"
                  else
                    [ "$3 $4" = "-q --filter" ] || exit 95
                    label="$5"
                  fi
                  case "$label" in label=com.docker.compose.project=pdfhub-drill-*) ;; *) exit 96 ;; esac
                  [ "$kind" != "${FAIL_INVENTORY:-}" ] || exit 88
                  if [ "$kind" = "${LEFTOVER:-}" ]; then printf '%s\\n' stub-leftover; fi
                else
                  exit 97
                fi
            """))
            for tool in bin_dir.iterdir():
                tool.chmod(0o755)
            env = {
                "PATH": f"{bin_dir}{os.pathsep}{os.defpath}",
                "HOME": str(root),
                "TMPDIR": str(root),
                **controls,
            }
            return subprocess.run(
                ["bash", str(scripts / "dr-drill.sh"), str(backup)],
                env=env, capture_output=True, text=True, timeout=10, check=False,
            )

    def test_reports_pass_only_after_verified_cleanup(self):
        for backend in ("local", "s3"):
            with self.subTest(backend=backend):
                result = self.run_drill(STORAGE=backend)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("restored, validated, and removed", result.stdout)

    def test_unbound_or_corrupted_input_stops_before_starting_docker(self):
        for controls in (
            {"MISSING_PIN": "postgres.dump"}, {"MISSING_PIN": "pdf-data.tar.gz"},
            {"STORAGE": "s3", "MISSING_PIN": "s3-objects.tar.gz"},
            {"DUPLICATE_PIN": True}, {"CORRUPT": "postgres.dump"},
        ):
            with self.subTest(controls=controls):
                result = self.run_drill(**controls)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertNotIn("starting isolated dependencies", result.stdout)
                self.assertNotIn("dr-drill: PASS", result.stdout)

    def test_cleanup_failure_never_reports_pass(self):
        for controls in (
            {"DOWN_EXIT": "7"}, {"REMOVE_EXIT": "8"},
            {"LEFTOVER": "container"}, {"LEFTOVER": "network"},
            {"LEFTOVER": "volume"}, {"FAIL_INVENTORY": "network"},
        ):
            with self.subTest(controls=controls):
                result = self.run_drill(**controls)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertNotIn("dr-drill: PASS", result.stdout)
                self.assertIn("cleanup not confirmed", result.stderr)

    def test_cleanup_does_not_override_the_original_restore_failure(self):
        result = self.run_drill(RESTORE_EXIT="19", DOWN_EXIT="7")
        self.assertEqual(result.returncode, 19, result.stdout + result.stderr)
        self.assertNotIn("dr-drill: PASS", result.stdout)
        self.assertIn("cleanup not confirmed", result.stderr)


if __name__ == "__main__":
    unittest.main()
